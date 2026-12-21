#include "PluginEditor.h"

SimpleDelayAudioProcessorEditor::SimpleDelayAudioProcessorEditor(SimpleDelayAudioProcessor& p)
    : juce::AudioProcessorEditor(&p), processor(p)
{
    // Set up title
    title.setText("SimpleDelay", juce::dontSendNotification);
    title.setJustificationType(juce::Justification::centred);
    title.setFont(juce::Font(18.0f, juce::Font::bold));
    addAndMakeVisible(title);

    // Set up delay time slider (rotary knob)
    delayTimeSlider.setSliderStyle(juce::Slider::Rotary);
    delayTimeSlider.setTextBoxStyle(juce::Slider::TextBoxBelow, false, 60, 20);
    delayTimeSlider.setRange(1.0, 2000.0, 1.0);
    delayTimeSlider.setValue(500.0);
    addAndMakeVisible(delayTimeSlider);

    // Create the attachment to link the slider to the parameter
    delayTimeAttachment = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(
        processor.apvts, "delayTime", delayTimeSlider);

    // Set up delay time label
    delayTimeLabel.setText("Delay Time (ms)", juce::dontSendNotification);
    delayTimeLabel.setJustificationType(juce::Justification::centred);
    delayTimeLabel.attachToComponent(&delayTimeSlider, false);
    addAndMakeVisible(delayTimeLabel);

    setSize(300, 350);
}

void SimpleDelayAudioProcessorEditor::paint(juce::Graphics& g)
{
    g.fillAll(juce::Colours::darkgrey);

    // Draw a subtle border
    g.setColour(juce::Colours::lightgrey);
    g.drawRect(getLocalBounds(), 2);
}

void SimpleDelayAudioProcessorEditor::resized()
{
    auto bounds = getLocalBounds();

    // Title at the top
    title.setBounds(bounds.removeFromTop(50));

    // Add some padding
    bounds.reduce(20, 20);

    // Delay time slider in the center
    delayTimeSlider.setBounds(bounds.removeFromTop(150).withSizeKeepingCentre(100, 100));

    // Label below the slider (already attached)
    delayTimeLabel.setBounds(bounds.removeFromTop(30));
}
